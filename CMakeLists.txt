##
# @file     CMakeLists.txt
# @brief    Root CMake configuration for air documentation and test targets
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

cmake_minimum_required(VERSION 3.20)

project(air LANGUAGES NONE)

include(CTest)
enable_testing()

add_subdirectory(docs)
