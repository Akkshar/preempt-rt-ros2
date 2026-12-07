// Fixed-period control loop for the PREEMPT_RT study (application layer).
//
// A dedicated SCHED_FIFO thread wakes on absolute CLOCK_MONOTONIC deadlines
// (clock_nanosleep TIMER_ABSTIME), the pattern ros2_control uses, rather than
// an executor timer. Each cycle it:
//   1. records the actual wake time (wake latency = wake - deadline),
//   2. toggles one GPIO line (hardware ground truth for the logic analyser),
//   3. hands the wake time to a publisher thread through a lock-free
//      single-producer/single-consumer ring + sem_post (neither can block),
//   4. records when the hand-off returned.
// The RT thread never calls into ROS 2. A normal-priority publisher thread
// publishes a std_msgs/Header whose stamp carries the RT wake time, so the
// sink's latency is end to end (hand-off queueing + middleware). This is the
// realtime_tools/ros2_control pattern; publishing directly from the RT thread
// blocked it for up to 8 ms (Pi, 2026-10-11, 46/46 late episodes).
// No allocation and no I/O inside the loop: samples go into a buffer sized
// before the loop starts and are written to CSV after it ends.
//
// Output CSV columns: cycle,deadline_ns,wake_ns,handoff_ns,warmup
//   warmup = 1 for cycles in the first --settle-s seconds (kept, flagged).
// stderr summary: cycles, hand-offs dropped because the ring was full.

#include <gpiod.h>
#include <semaphore.h>

#include <array>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <memory>
#include <thread>
#include <vector>

#include "common.hpp"
#include "rclcpp/rclcpp.hpp"
#include "std_msgs/msg/header.hpp"

using rtloop::mono_ns;

namespace {

struct Sample {
  int64_t deadline_ns;
  int64_t wake_ns;
  int64_t handoff_ns;
};

// Single-producer (RT thread) / single-consumer (publisher thread) ring of
// send timestamps. push() is wait-free and never blocks; a full ring drops the
// item and counts it, so the RT thread is never held up by the publisher.
class SpscRing {
 public:
  SpscRing() { sem_init(&items_, 0, 0); }
  ~SpscRing() { sem_destroy(&items_); }
  bool push(int64_t v) {
    const size_t h = head_.load(std::memory_order_relaxed);
    const size_t next = (h + 1) % kCap;
    if (next == tail_.load(std::memory_order_acquire)) { ++dropped_; return false; }
    buf_[h] = v;
    head_.store(next, std::memory_order_release);
    sem_post(&items_);  // futex wake; does not block
    return true;
  }
  // Waits up to timeout for an item; false on timeout.
  bool pop(int64_t& v, int timeout_ms) {
    timespec ts{};
    clock_gettime(CLOCK_REALTIME, &ts);  // sem_timedwait takes CLOCK_REALTIME
    ts.tv_nsec += static_cast<long>(timeout_ms) * 1000000L;
    ts.tv_sec += ts.tv_nsec / 1000000000L;
    ts.tv_nsec %= 1000000000L;
    if (sem_timedwait(&items_, &ts) != 0) return false;
    const size_t t = tail_.load(std::memory_order_relaxed);
    v = buf_[t];
    tail_.store((t + 1) % kCap, std::memory_order_release);
    return true;
  }
  size_t dropped() const { return dropped_; }

 private:
  static constexpr size_t kCap = 4096;
  std::array<int64_t, kCap> buf_{};
  std::atomic<size_t> head_{0}, tail_{0};
  size_t dropped_ = 0;  // written by the producer only; read after join
  sem_t items_;
};

// Pi 5 GPIO lives on the RP1 chip; its /dev/gpiochipN number varies by kernel,
// so open it by label. libgpiod v1 API: Ubuntu 24.04 ships libgpiod 1.6.3.
class Gpio {
 public:
  Gpio(const std::string& label, int line) {
    if (line < 0) return;  // GPIO disabled (e.g. build/test host)
    chip_ = gpiod_chip_open_by_label(label.c_str());
    if (!chip_) throw std::runtime_error("GPIO chip with label '" + label + "' not found");
    line_ = gpiod_chip_get_line(chip_, static_cast<unsigned int>(line));
    if (!line_ || gpiod_line_request_output(line_, "rt_loop", 0) != 0)
      throw std::runtime_error("failed to request GPIO line " + std::to_string(line));
  }
  ~Gpio() {
    if (line_) gpiod_line_release(line_);
    if (chip_) gpiod_chip_close(chip_);
  }
  void toggle() {
    if (!line_) return;
    level_ = !level_;
    gpiod_line_set_value(line_, level_ ? 1 : 0);
  }

 private:
  bool level_ = false;
  gpiod_chip* chip_ = nullptr;
  gpiod_line* line_ = nullptr;
};

}  // namespace

int main(int argc, char** argv) {
  rtloop::Args a(argc, argv, {
      {"out", "ros2-loop.csv"}, {"duration", "600"}, {"period-us", "1000"},
      {"prio", "80"}, {"cpu", ""}, {"gpio-chip-label", "pinctrl-rp1"},
      {"gpio-line", "27"}, {"settle-s", "5"}, {"topic", "rt_loop"},
      {"qos-depth", "10"}, {"reliability", "reliable"}, {"dds-prio", "0"}});
  const int64_t period_ns = a.num("period-us") * 1000;
  const int64_t duration_s = a.num("duration");
  const int64_t settle_ns = a.num("settle-s") * 1000000000LL;
  const int prio = static_cast<int>(a.num("prio"));
  const int cpu = a.str("cpu").empty() ? -1 : static_cast<int>(a.num("cpu"));
  const size_t n_cycles = static_cast<size_t>(duration_s * 1000000000LL / period_ns);

  // Middleware threads (created inside init/Node) and the publisher thread inherit this.
  if (!rtloop::set_fifo_for_children(static_cast<int>(a.num("dds-prio")))) return 2;
  rclcpp::init(argc, argv);
  auto node = std::make_shared<rclcpp::Node>("rt_loop");
  auto pub = node->create_publisher<std_msgs::msg::Header>(
      a.str("topic"), rtloop::make_qos(a.num("qos-depth"), a.str("reliability")));

  Gpio gpio(a.str("gpio-chip-label"), static_cast<int>(a.num("gpio-line")));
  std::vector<Sample> samples(n_cycles);  // allocated and touched before the loop
  SpscRing ring;

  // Publisher thread: the only thread that calls into ROS 2. Normal priority by
  // default; with --dds-prio it inherits that SCHED_FIFO priority from main.
  std::atomic<bool> rt_done{false};
  std::thread publisher([&] {
    std_msgs::msg::Header msg;  // frame_id stays empty: no per-message allocation
    int64_t sent;
    while (true) {
      if (ring.pop(sent, 50)) {
        msg.stamp.sec = static_cast<int32_t>(sent / 1000000000LL);
        msg.stamp.nanosec = static_cast<uint32_t>(sent % 1000000000LL);
        pub->publish(msg);
      } else if (rt_done.load()) {
        break;  // RT loop finished and the ring is drained
      }
    }
  });

  std::atomic<int> rc{0};
  std::thread rt([&] {
    if (!rtloop::make_realtime(prio, cpu)) { rc = 2; return; }
    // Let discovery settle so the sink is matched before the first deadline.
    std::this_thread::sleep_for(std::chrono::seconds(2));
    int64_t deadline = mono_ns() + period_ns;
    for (size_t i = 0; i < n_cycles; ++i) {
      timespec ts{static_cast<time_t>(deadline / 1000000000LL),
                  static_cast<long>(deadline % 1000000000LL)};
      while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, nullptr) == EINTR) {}
      const int64_t wake = mono_ns();
      gpio.toggle();
      ring.push(wake);
      samples[i] = {deadline, wake, mono_ns()};
      deadline += period_ns;  // fixed schedule: an overrun is recorded, never absorbed
    }
  });
  rt.join();
  rt_done = true;
  publisher.join();
  if (rc != 0) {
    rclcpp::shutdown();
    return rc;
  }

  FILE* f = std::fopen(a.str("out").c_str(), "w");
  if (!f) { std::perror("fopen"); rclcpp::shutdown(); return 1; }
  std::fprintf(f, "cycle,deadline_ns,wake_ns,handoff_ns,warmup\n");
  const int64_t t0 = samples.empty() ? 0 : samples[0].deadline_ns;
  for (size_t i = 0; i < samples.size(); ++i) {
    const auto& s = samples[i];
    std::fprintf(f, "%zu,%lld,%lld,%lld,%d\n", i, (long long)s.deadline_ns,
                 (long long)s.wake_ns, (long long)s.handoff_ns,
                 (s.deadline_ns - t0) < settle_ns ? 1 : 0);
  }
  std::fclose(f);
  std::fprintf(stderr, "loop_node: %zu cycles written to %s; hand-offs dropped (ring full): %zu\n",
               samples.size(), a.str("out").c_str(), ring.dropped());
  rclcpp::shutdown();
  return 0;
}
