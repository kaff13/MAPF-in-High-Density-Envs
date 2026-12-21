BR_MODULE := lab/_brap$(shell $(PYTHON) -c 'import sysconfig;print(sysconfig.get_config_var("EXT_SUFFIX"))')
BR_SOURCES := brap/lacam.cpp brap/heuristic.cpp
BR_OBJECTS := $(patsubst brap/%.cpp,build/br_%.o,$(BR_SOURCES)) build/br_bindings.o
build/br_bindings.o: CPPFLAGS += $(shell $(PYTHON) -m pybind11 --includes)
build/br_%.o: brap/%.cpp
	@mkdir -p build
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -c $< -o $@
$(BR_MODULE): $(BR_OBJECTS) build/search.o
	$(CXX) -shared $^ $(LDLIBS) -o $@
all: $(BR_MODULE)
-include $(BR_OBJECTS:.o=.d)
