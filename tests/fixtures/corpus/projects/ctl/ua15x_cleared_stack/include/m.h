#ifndef M_H
#define M_H
#include <stdint.h>
#include <stddef.h>
struct value { union { int number; const char *text; } as; enum { NUMBER, TEXT } kind; };
int last_pushed(int a, int b);
#endif
