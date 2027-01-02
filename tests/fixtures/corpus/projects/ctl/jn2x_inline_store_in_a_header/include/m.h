#ifndef M_H
#define M_H
struct entry { int value; int times; };
inline void set_entry(struct entry *e, int value) { e->value = value; e->times += 1; }
int fill_rows(struct entry *rows, int n, int v);
int set_one(struct entry *e, int v);
#endif
