CXX ?= c++
CXXFLAGS ?= -O3 -DNDEBUG
PYTHON ?= python3
COMPILE = $(CXX) $(CXXFLAGS) -std=c++20 -Wall -Wextra -Wpedantic -Iinclude
SOURCES := $(wildcard src/*.cpp)
OBJ := $(patsubst src/%.cpp,build/%.o,$(SOURCES))
CORE := $(filter-out build/main.o,$(OBJ))

.PHONY: all example test parity visualize benchmark plots charts map-figures dashboard movies
all: build/transit

build/%.o: src/%.cpp
	@mkdir -p build
	$(COMPILE) -MMD -MP -c $< -o $@

build/transit: $(OBJ)
	$(CXX) $(CXXFLAGS) $^ -o $@

build/test_core: tests/test_core.cpp $(CORE) src/planner.hpp include/mapf.hpp
	$(COMPILE) -Isrc -UNDEBUG $< $(CORE) -o $@

-include $(OBJ:.o=.d)

example: all
	build/transit examples/small/input.hd > build/example.json
	$(PYTHON) tools/validate.py examples/small/input.hd build/example.json

test: all build/test_core
	build/test_core
	$(PYTHON) -m unittest discover -s tests -v

parity: all
	$(PYTHON) experiments/parity.py

visualize: example
	$(PYTHON) visualization/view.py examples/small/input.hd build/example.json build/replay.html

benchmark: all
	$(PYTHON) experiments/run.py --limit 3

charts map-figures: plots
plots:
	$(PYTHON) -m experiments.analyze
	$(PYTHON) -m experiments.charts

dashboard:
	$(PYTHON) visualization/dashboard.py

movies: all
	$(PYTHON) visualization/render.py --large
