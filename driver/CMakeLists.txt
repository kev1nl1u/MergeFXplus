# Driver "MergeFX+" per rekordbox. In una console con Visual Studio (Build Tools):
#   cmake -S driver -B build/driver -A x64 && cmake --build build/driver --config Release
# L'installer lo registra in Windows: vedi packaging/MergeFX+.iss.
cmake_minimum_required(VERSION 3.20)
project(mergefx_asio LANGUAGES CXX RC)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded")       # dentro la DLL: niente Visual C++ Redistributable da installare

add_library(mergefx_asio SHARED mergefx_asio.cpp mergefx_asio.def mergefx_asio.rc)
set_target_properties(mergefx_asio PROPERTIES PREFIX "")
target_compile_definitions(mergefx_asio PRIVATE UNICODE _UNICODE NOMINMAX WIN32_LEAN_AND_MEAN _CRT_SECURE_NO_WARNINGS
                           _WIN32_WINNT=0x0A00)
target_link_libraries(mergefx_asio PRIVATE advapi32 avrt ole32 user32 userenv uuid winmm)
if(MSVC)
    target_compile_options(mergefx_asio PRIVATE "$<$<COMPILE_LANGUAGE:CXX>:/W4;/permissive-;/utf-8>")
    target_link_options(mergefx_asio PRIVATE /Brepro)     # stessi sorgenti, stessa DLL: l'installer la cambia solo se serve
endif()
