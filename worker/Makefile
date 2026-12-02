CXX      ?= g++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -fstack-protector-strong -D_FORTIFY_SOURCE=2 -fPIE
LDFLAGS  ?= -pie
LDLIBS   := -lcurl

robot: src/robot.cpp src/logica.hpp
	$(CXX) $(CXXFLAGS) $< -o $@ $(LDFLAGS) $(LDLIBS)

# Sin -DNDEBUG: los assert deben estar activos.
test_logica: src/test_logica.cpp src/logica.hpp
	$(CXX) $(CXXFLAGS) $< -o $@ $(LDFLAGS)

test: test_logica
	./test_logica

clean:
	rm -f robot test_logica

.PHONY: clean test
