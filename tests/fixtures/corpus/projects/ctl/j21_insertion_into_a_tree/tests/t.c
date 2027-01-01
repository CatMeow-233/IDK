#include "m.h"
int main(void) { struct node *t = 0; t = tree_insert(t, 5); t = tree_insert(t, 3); t = tree_insert(t, 8); int r = tree_min(t) != 3 || tree_has(t, 4); tree_free(t); return r; }
