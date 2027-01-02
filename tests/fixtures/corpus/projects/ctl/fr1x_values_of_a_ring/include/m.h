#ifndef M_H
#define M_H
#include <stdint.h>
#include <stddef.h>
struct ring { uint16_t slots[1024]; uint16_t used; };
struct text { char letters[1200]; int length; };
union limit { unsigned : 8; int value; };
struct place { int column, row; };
struct tile { struct place place; int kind; };
int sum_of(uint32_t at);
#endif
