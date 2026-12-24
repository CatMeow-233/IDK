#include "m.h"
int main(void) { struct list l = {{0, 1}, 0}; struct node n; l.tail = &l.first; return list_append(&l, &n) != 0 || l.tail != &n; }
