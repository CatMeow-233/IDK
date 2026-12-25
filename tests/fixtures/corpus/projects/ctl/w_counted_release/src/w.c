#include "w.h"
#include <stdlib.h>
void node_drop(struct node **slot)
{
    free(*slot);
    *slot = NULL;
}
