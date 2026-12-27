#include "w.h"
#include <stdlib.h>
int main(void) { struct item from[2] = { {"b", 'k', 2}, {"a", 'k', 1} }, *items = sorted_copy(from, 2); if (items == NULL) return 1; visit_first(items, 2); int is_wrong = items[0].id != 1 || items[0].kind != 'k'; free(items); return is_wrong; }
