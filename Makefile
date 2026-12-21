PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
CXXFLAGS ?= -O3 -DNDEBUG
CXXFLAGS += -std=c++20 -Wall -Wextra -Wpedantic -fPIC -fvisibility=hidden -MMD -MP
CPPFLAGS += -Icpp/include
MODULE := lab/_native$(shell $(PYTHON) -c 'import sysconfig;print(sysconfig.get_config_var("EXT_SUFFIX"))')
SOURCES := $(wildcard cpp/src/*.cpp)
OBJECTS := $(patsubst cpp/src/%.cpp,build/%.o,$(SOURCES))
ifeq ($(shell uname),Darwin)
LDLIBS += -undefined dynamic_lookup
endif

.PHONY: all test smoke dashboard
all: $(MODULE)
build/bindings.o: CPPFLAGS += $(shell $(PYTHON) -m pybind11 --includes)
build/%.o: cpp/src/%.cpp
	@mkdir -p build
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -c $< -o $@
$(MODULE): $(OBJECTS)
	$(CXX) -shared $^ $(LDLIBS) -o $@
test: all check-core
	MPLCONFIGDIR=$(CURDIR)/build/mpl $(PYTHON) -m unittest discover -s tests
smoke: all
	$(PYTHON) -m lab run presets/smoke.json
dashboard:
	$(PYTHON) -m lab serve
-include $(OBJECTS:.o=.d)

CORE := $(filter-out build/bindings.o,$(OBJECTS))
.PHONY: core check-core
core: build/libmapf_hd.a
build/libmapf_hd.a: $(CORE)
	$(AR) rcs $@ $^
check-core: core
	$(CXX) $(CPPFLAGS) -std=c++20 cpp/tests.cpp build/libmapf_hd.a -o build/native-check
	./build/native-check

.PHONY: sanitize
sanitize:
	@mkdir -p build
	$(CXX) $(CPPFLAGS) -std=c++20 -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer $(filter-out cpp/src/bindings.cpp,$(SOURCES)) cpp/tests.cpp -o build/sanitize
	./build/sanitize

.PHONY: benchmark benchmark-check
benchmark: all
	MPLCONFIGDIR=$(CURDIR)/build/mpl $(PYTHON) -u -m tools.run_suite
benchmark-check: all
	MPLCONFIGDIR=$(CURDIR)/build/mpl $(PYTHON) -u -m tools.run_suite --dry-run

# BRaP uses an independent extension so the original solver binary stays unchanged.
include brap/Makefile
