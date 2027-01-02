#ifndef BOX_H
#define BOX_H
struct box { int limit; int used; };
/* 0 and an empty box if limit is 1 to 100, else -1 */
int box_open(struct box *b, int limit);
/* how many of n items fit; counts them as used */
int box_fill(struct box *b, int n);
#endif
