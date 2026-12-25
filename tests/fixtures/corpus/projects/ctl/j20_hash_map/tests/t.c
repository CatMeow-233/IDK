#include "m.h"
int main(void) { struct map *m = map_new(2); if (!m) return 1; map_put(m, "x", 1); map_put(m, "y", 2); map_put(m, "x", 3); int r = *map_get(m, "x") != 3 || m->count != 2; map_free(m); return r; }
