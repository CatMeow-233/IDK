#include <assert.h>
#include "leanc.h"
#include "w.h"
#include <stdlib.h>
#include <string.h>
float nondet_float(void); double nondet_double(void);

static int released;
void free(void *block)
{
    if (block != NULL)
        released++;
}
int main(void)
{
    struct node item;
    struct node *n = nondet_int() != 0 ? &item : NULL;
    int expected = n != NULL;
    node_drop(&n);
    LEANC_REACH("called");
    assert(released == expected && n == NULL);
    return 0;
}
