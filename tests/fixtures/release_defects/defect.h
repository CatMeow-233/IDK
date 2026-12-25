#ifndef DEFECT_H
#define DEFECT_H
#include <stddef.h>
#ifdef __CPROVER__
unsigned nondet_uint(void);
#define ANY(value) nondet_uint()
#define CHECK(condition) __CPROVER_assert(condition, "holds in the build")
#else
#define ANY(value) (value)
#define CHECK(condition) do { if (!(condition)) return 1; } while (0)
#endif
#endif
