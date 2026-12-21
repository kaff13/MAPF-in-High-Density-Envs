CXX ?= c++
CXXFLAGS ?= -O3
FLAGS = $(CXXFLAGS) -std=c++20 -Wall -Wextra -Wpedantic -Iinclude
OBJ := $(patsubst src/%.cpp,build/%.o,$(wildcard src/*.cpp))
.PHONY: all test
all: build/transit
build/%.o: src/%.cpp
	@mkdir -p build
	$(CXX) $(FLAGS) -MMD -MP -c $< -o $@
-include $(OBJ:.o=.d)
build/transit: main.cpp $(OBJ)
	$(CXX) $(FLAGS) $^ -o $@
build/tests: tests.cpp $(OBJ)
	$(CXX) $(FLAGS) -UNDEBUG $^ -o $@
test: all build/tests
	./build/tests
	./build/transit < warehouse.hd > build/warehouse.plan
	grep -x 'solved 69' build/warehouse.plan
