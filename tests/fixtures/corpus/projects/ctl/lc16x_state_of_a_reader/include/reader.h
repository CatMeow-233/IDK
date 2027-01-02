#ifndef READER_H
#define READER_H
#include <stddef.h>
#include <stdint.h>
enum state { START, BODY, DONE };
typedef int (*sink)(int byte);
int body_length(const char *s, int n, sink out);
#endif
