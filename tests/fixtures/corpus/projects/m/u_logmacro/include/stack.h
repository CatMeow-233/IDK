#ifndef STACK_H
#define STACK_H
#include <stdio.h>
#include <stddef.h>
#define STACK_CAP 2
#define STACK_LOG(msg) fprintf(stderr, "stack: %s\n", (msg))
struct stack { int v[STACK_CAP]; size_t n; };
int stack_push(struct stack *s, int x);
#endif
