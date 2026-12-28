#ifndef M_H
#define M_H
struct state { int mode : 3; int : 0; int level : 5; };
struct point { int x, y; };
#define ORIGIN ((struct point){0, 0})
const char *label_of(int number, int *mode);
#endif
