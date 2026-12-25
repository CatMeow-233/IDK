#ifndef FLAGS_H
#define FLAGS_H
#include <stddef.h>
struct flag { _Bool set; long owner; };
int flags_stored(size_t count, size_t i);
#endif
