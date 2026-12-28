#ifndef PARTS_H
#define PARTS_H
#include <stddef.h>
enum size { SMALL, MEDIUM, LARGE };
extern const int prices[];
extern int calls;
enum size next_size(enum size size);
int sum_up(const int costs[], size_t n);
void count_call(void);
#endif
