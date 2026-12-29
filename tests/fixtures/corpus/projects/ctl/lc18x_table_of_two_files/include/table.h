#ifndef TABLE_H
#define TABLE_H
#include <stddef.h>
#include <stdint.h>
struct entry { int kind; union { int whole; float real; } as; };
extern struct entry table[4];
int odd_entries(int n);
int marked(const int *v, int n);
#endif
