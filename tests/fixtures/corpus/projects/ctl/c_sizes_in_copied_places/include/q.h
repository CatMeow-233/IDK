#ifndef Q_H
#define Q_H
#include <stddef.h>
struct q_header { unsigned char kind; unsigned char length; };
struct q_packet { struct q_header header; unsigned char body[4]; };
int q_name_length(const char *name);
int q_frame(unsigned char *frame, size_t size, unsigned char value, double *levels, double by);
#endif
