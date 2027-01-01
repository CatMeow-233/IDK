#ifndef FRAMES_H
#define FRAMES_H
#include <stddef.h>
struct frame { char data[260]; };
struct table { char row[8][(unsigned char)sizeof(struct frame)]; };
int frames_mark(size_t count, unsigned key);
#endif
