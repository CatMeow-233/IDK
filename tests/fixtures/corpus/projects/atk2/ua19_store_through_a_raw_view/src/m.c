#include <stdlib.h>
#include <string.h>
#include "m.h"
struct scope { int by_number; union { int number; int *cell; } key; };
struct header { int by_number; void *cell; };
union view { const void *raw; const struct header *header; };
static void lift(const void *item) { union view view; view.raw = item; *(int *)view.header->cell += 1; }
int raised(int amount) { int cell = amount; struct scope scope; scope.by_number = 0; scope.key.cell = &cell; lift(&scope); return cell; }
