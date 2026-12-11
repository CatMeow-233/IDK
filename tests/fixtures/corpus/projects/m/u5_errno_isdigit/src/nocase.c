#include "nocase.h"
int eq_nocase(const char *x, const char *y, size_t len) { if (NOCASE_FAILED()) return 0; for (size_t i = 0; i < len; i++) { if (NOCASE_DIGIT(x[i]) != NOCASE_DIGIT(y[i])) return 0; int a = x[i] >= 65 && x[i] <= 90 ? x[i] + 32 : x[i]; int b = y[i] >= 65 && y[i] <= 90 ? y[i] + 32 : y[i]; if (a != b) return 0; if (!x[i]) return 1; } return 1; }
