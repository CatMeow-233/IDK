#include "w.h"
#include <string.h>
size_t copy_name(char *dst, size_t cap, const char *src) {
  if (cap == 0) return 0;
  size_t n = min(strlen(src), cap - 1);
  memcpy(dst, src, n);
  dst[n] = '\0';
  return n;
}
