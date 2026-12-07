// Subscriber for the control loop (separate process). Records, per message,
// the monotonic send time carried in the Header stamp and the monotonic
// receive time at callback entry. Publish-to-subscribe latency =
// recv_ns - sent_ns; both on CLOCK_MONOTONIC of the same board.
//
// Output CSV columns: sent_ns,recv_ns
// Runs its executor thread at SCHED_FIFO --prio (default 79, just below the
// loop) so the measured latency is the middleware's, not CFS scheduling noise.

#include <vector>

#include "common.hpp"
#include "rclcpp/rclcpp.hpp"
#include "std_msgs/msg/header.hpp"

using rtloop::mono_ns;

int main(int argc, char** argv) {
  rtloop::Args a(argc, argv, {
      {"out", "ros2-sink.csv"}, {"duration", "602"}, {"prio", "79"},
      {"cpu", ""}, {"topic", "rt_loop"}, {"expected-rate-hz", "1000"},
      {"qos-depth", "10"}, {"reliability", "reliable"}, {"dds-prio", "0"}});
  const int64_t duration_s = a.num("duration");
  const int cpu = a.str("cpu").empty() ? -1 : static_cast<int>(a.num("cpu"));
  const size_t cap = static_cast<size_t>(duration_s * a.num("expected-rate-hz") * 11 / 10);

  struct Rx { int64_t sent_ns, recv_ns; };
  std::vector<Rx> rx(cap);  // touched up front; the callback only writes into it
  size_t n = 0;
  size_t overflow = 0;

  // Middleware receive threads (created inside init/Node) inherit this policy.
  if (!rtloop::set_fifo_for_children(static_cast<int>(a.num("dds-prio")))) return 2;
  rclcpp::init(argc, argv);
  auto node = std::make_shared<rclcpp::Node>("rt_sink");
  auto sub = node->create_subscription<std_msgs::msg::Header>(
      a.str("topic"), rtloop::make_qos(a.num("qos-depth"), a.str("reliability")),
      [&](const std_msgs::msg::Header& m) {
        const int64_t now = mono_ns();
        if (n < cap) {
          rx[n++] = {int64_t(m.stamp.sec) * 1000000000LL + m.stamp.nanosec, now};
        } else {
          ++overflow;
        }
      });

  if (!rtloop::make_realtime(static_cast<int>(a.num("prio")), cpu)) {
    rclcpp::shutdown();
    return 2;
  }
  rclcpp::executors::SingleThreadedExecutor exec;
  exec.add_node(node);
  const int64_t end = mono_ns() + duration_s * 1000000000LL;
  while (rclcpp::ok() && mono_ns() < end) {
    exec.spin_some(std::chrono::milliseconds(100));
  }

  FILE* f = std::fopen(a.str("out").c_str(), "w");
  if (!f) { std::perror("fopen"); rclcpp::shutdown(); return 1; }
  std::fprintf(f, "sent_ns,recv_ns\n");
  for (size_t i = 0; i < n; ++i)
    std::fprintf(f, "%lld,%lld\n", (long long)rx[i].sent_ns, (long long)rx[i].recv_ns);
  std::fclose(f);
  std::fprintf(stderr, "sink_node: %zu messages, %zu overflowed, written to %s\n",
               n, overflow, a.str("out").c_str());
  rclcpp::shutdown();
  return overflow ? 3 : 0;
}
