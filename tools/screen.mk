# Invoke with make -f tools/screen.mk. Keep the optional driver outside lab binaries.
include Makefile
SCREEN := build/_screen$(shell $(PYTHON) -c 'import sysconfig;print(sysconfig.get_config_var("EXT_SUFFIX"))')
.PHONY: screen
screen: $(MODULE) $(SCREEN)
$(SCREEN): tools/native_screen.cpp build/libmapf_hd.a
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) $(shell $(PYTHON) -m pybind11 --includes) -shared $^ $(LDLIBS) -o $@
