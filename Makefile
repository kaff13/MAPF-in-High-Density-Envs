CXX ?= c++
CXXFLAGS ?= -O3 -DNDEBUG
PYTHON ?= python3
SOURCES := $(wildcard src/*.cpp)
OBJ := $(patsubst src/%.cpp,build/%.o,$(SOURCES))
.PHONY: all example test plots visualize benchmark
all: build/transit
build/%.o: src/%.cpp
	@mkdir -p build
	$(CXX) $(CXXFLAGS) -std=c++20 -Wall -Wextra -Wpedantic -Iinclude -MMD -MP -c $< -o $@
build/transit: $(OBJ)
	$(CXX) $(CXXFLAGS) $^ -o $@
-include $(OBJ:.o=.d)
example: all
	build/transit examples/small/input.hd > build/example.json
	$(PYTHON) tools/validate.py examples/small/input.hd build/example.json
test: all
	$(PYTHON) -m unittest discover -s tests -v
plots:
	$(PYTHON) experiments/analyze.py
visualize: example
	$(PYTHON) visualization/view.py examples/small/input.hd build/example.json build/replay.html
benchmark: all
	$(PYTHON) experiments/run.py --limit 3
.PHONY: dashboard
dashboard:
	$(PYTHON) visualization/dashboard.py
.PHONY: movies
movies: all
	$(PYTHON) visualization/render.py --large
