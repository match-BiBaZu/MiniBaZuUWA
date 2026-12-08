cmake_minimum_required(VERSION 3.24)
project(MiniBaZuUWA VERSION 0.1.0 LANGUAGES CXX)

include(CTest)
find_package(Threads REQUIRED)
include(FetchContent)

# Use the standalone library subdirectory. The upstream top-level project
# configures its own tools, tests, and installation package.
FetchContent_Declare(beckhoff_ads
    GIT_REPOSITORY https://github.com/Beckhoff/ADS.git
    GIT_TAG 24e598a113edfdc0d34414bfefb847930d94cb87
    SOURCE_SUBDIR AdsLib
)
FetchContent_MakeAvailable(beckhoff_ads)
target_compile_features(AdsLib PRIVATE cxx_std_14)
target_compile_definitions(AdsLib PRIVATE CONFIG_DEFAULT_LOGLEVEL=2)

add_library(minibazuuwa_ads STATIC src/ads.cpp)
add_library(MiniBaZuUWA::ads ALIAS minibazuuwa_ads)
target_include_directories(minibazuuwa_ads PUBLIC include)
target_compile_features(minibazuuwa_ads PUBLIC cxx_std_20)
target_link_libraries(minibazuuwa_ads PRIVATE AdsLib)

add_executable(minibazu-ads src/main.cpp)
target_link_libraries(minibazu-ads PRIVATE MiniBaZuUWA::ads)

if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(minibazuuwa_ads PRIVATE -Wall -Wextra -Wpedantic)
    target_compile_options(minibazu-ads PRIVATE -Wall -Wextra -Wpedantic)
endif()

if(BUILD_TESTING)
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    add_test(NAME ads_integration
        COMMAND Python3::Interpreter ${CMAKE_CURRENT_SOURCE_DIR}/tests/integration.py
                $<TARGET_FILE:minibazu-ads>)
    set_tests_properties(ads_integration PROPERTIES TIMEOUT 35)
    add_test(NAME dashboard_http
        COMMAND Python3::Interpreter ${CMAKE_CURRENT_SOURCE_DIR}/tests/dashboard_test.py)
    set_tests_properties(dashboard_http PROPERTIES TIMEOUT 20)
endif()
