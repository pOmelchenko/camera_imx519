CXX ?= g++
CXXFLAGS ?= -O3 -Wall -Wextra
PACKAGES := libcamera sdl2 glesv2

.PHONY: demo check
demo: build/imx519-demo

build/imx519-demo: demo/imx519-demo.cpp Makefile
	pkg-config --print-errors --exists $(PACKAGES)
	mkdir -p $(@D)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++17 -pthread $< -o $@.new \
		$(LDFLAGS) $$(pkg-config --cflags --libs $(PACKAGES)) $(LDLIBS)
	mv $@.new $@

check: demo
	./build/imx519-demo --self-test
