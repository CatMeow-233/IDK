#ifndef W_H
#define W_H
#include <stddef.h>
enum { W_RAW = 2 };
struct w_report { char name[6]; char raw[2 * W_RAW + 1]; char text[14]; };
int w_report(struct w_report *report, const char *name, const unsigned char *raw, int value);
#endif
