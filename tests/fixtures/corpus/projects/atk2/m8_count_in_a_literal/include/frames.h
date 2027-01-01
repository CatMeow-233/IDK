#ifndef FRAMES_H
#define FRAMES_H
#include <stddef.h>
struct frame { char data[260]; };
struct shape { size_t count, width; };
int frames_mark(size_t count, unsigned key);
#endif
