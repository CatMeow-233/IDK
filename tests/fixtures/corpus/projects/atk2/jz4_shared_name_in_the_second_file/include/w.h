#ifndef W_H
#define W_H
#include <stdlib.h>
typedef enum { PLAIN, MARKED } mark;
struct job { int key; mark mark; struct job *next; };
int job_limit(void);
int job_count(int first, int second, unsigned share);
#endif
