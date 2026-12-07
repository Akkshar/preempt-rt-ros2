// Shared helpers for loop_node and sink_node.
#pragma once

#include <sys/mman.h>
#include <pthread.h>
#include <sched.h>
#include <time.h>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <stdexcept>
#include <string>

namespace rtloop {

inline int64_t mono_ns() {
  timespec ts{};
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return int64_t(ts.tv_sec) * 1000000000LL + ts.tv_nsec;
}

// Minimal "--key value" parser. Unknown keys are an error: a typo must not
// silently fall back to a default in a measurement run.
class Args {
 public:
  Args(int argc, char** argv, std::map<std::string, std::string> defaults)
      : v_(std::move(defaults)) {
    for (int i = 1; i < argc; ++i) {
      std::string k = argv[i];
      if (k.rfind("--", 0) != 0) continue;        // ROS args etc.
      k = k.substr(2);
      if (k == "ros-args") break;
      if (!v_.count(k)) throw std::runtime_error("unknown option --" + k);
      if (i + 1 >= argc) throw std::runtime_error("missing value for --" + k);
      v_[k] = argv[++i];
    }
  }
  std::string str(const std::string& k) const { return v_.at(k); }
  long num(const std::string& k) const { return std::stol(v_.at(k)); }

 private:
  std::map<std::string, std::string> v_;
};

// mlockall + SCHED_FIFO for the calling thread. Returns false (and says why)
// rather than continuing silently at normal priority.
inline bool make_realtime(int prio, int cpu) {
  if (mlockall(MCL_CURRENT | MCL_FUTURE) != 0) {
    std::perror("mlockall");
    return false;
  }
  sched_param sp{};
  sp.sched_priority = prio;
  if (int e = pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp)) {
    std::fprintf(stderr, "pthread_setschedparam(FIFO %d): %s\n", prio, std::strerror(e));
    return false;
  }
  if (cpu >= 0) {
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(cpu, &set);
    if (int e = pthread_setaffinity_np(pthread_self(), sizeof(set), &set)) {
      std::fprintf(stderr, "pthread_setaffinity_np(%d): %s\n", cpu, std::strerror(e));
      return false;
    }
  }
  return true;
}

// --dds-prio: switch the calling (main) thread to SCHED_FIFO *before* rclcpp::init,
// so every thread the middleware creates afterwards inherits that policy and priority
// (pthreads inherit the creator's scheduling unless told otherwise). 0 = leave normal.
inline bool set_fifo_for_children(int prio) {
  if (prio <= 0) return true;
  sched_param sp{};
  sp.sched_priority = prio;
  if (int e = pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp)) {
    std::fprintf(stderr, "dds-prio FIFO %d: %s\n", prio, std::strerror(e));
    return false;
  }
  return true;
}

}  // namespace rtloop

#include "rclcpp/qos.hpp"

namespace rtloop {

// --qos-depth / --reliability, identical on both ends.
inline rclcpp::QoS make_qos(long depth, const std::string& reliability) {
  rclcpp::QoS q(rclcpp::KeepLast(static_cast<size_t>(depth)));
  if (reliability == "best_effort") return q.best_effort();
  if (reliability == "reliable") return q.reliable();
  throw std::runtime_error("--reliability must be reliable or best_effort");
}

}  // namespace rtloop
