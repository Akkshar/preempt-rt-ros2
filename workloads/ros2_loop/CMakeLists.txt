cmake_minimum_required(VERSION 3.16)
project(ros2_loop CXX)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
endif()
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
add_compile_options(-Wall -Wextra -Wpedantic)

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(std_msgs REQUIRED)
find_package(PkgConfig REQUIRED)
# Ubuntu 24.04 ships libgpiod 1.6.x; the code uses the v1 API.
pkg_check_modules(GPIOD REQUIRED IMPORTED_TARGET libgpiod<2.0)

add_executable(loop_node src/loop_node.cpp)
target_link_libraries(loop_node PkgConfig::GPIOD pthread)
ament_target_dependencies(loop_node rclcpp std_msgs)

add_executable(sink_node src/sink_node.cpp)
target_link_libraries(sink_node pthread)
ament_target_dependencies(sink_node rclcpp std_msgs)

install(TARGETS loop_node sink_node DESTINATION lib/${PROJECT_NAME})

ament_package()
