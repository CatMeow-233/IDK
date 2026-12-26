#ifndef FRAMES_H
#define FRAMES_H
#include <stddef.h>
struct frame { char data[260]; };
int frames_clear(size_t count, size_t width, unsigned key);
#endif
