/**
 * @file     queue.cpp
 * @brief    Sample bounded telemetry queue with backpressure guard
 *
 * @copyright
 * Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
 * SPDX-License-Identifier: MIT
 *
 */

#include <cstddef>

namespace telemetry {

class BoundedQueue {
public:
    explicit BoundedQueue(std::size_t limit) : capacity_(limit), depth_(0) {}

    bool push(int frame_id) {
        if (depth_ >= capacity_) {
            return false;
        }
        last_frame_ = frame_id;
        depth_ += 1;
        return true;
    }

private:
    std::size_t capacity_;
    std::size_t depth_;
    int last_frame_{0};
};

class EventLoop {
public:
    bool step(BoundedQueue& queue, int frame_id) {
        return queue.push(frame_id);
    }
};

}  // namespace telemetry
