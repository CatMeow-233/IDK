#include <string.h>
#include "table.h"
static int ins(void) { struct table t; table_init(&t); insert(&t, 1, 5); return !find(&t, 1) || *find(&t, 1) != 5; }
static int rem(void) { struct table t; table_init(&t); insert(&t, 1, 5); remove(&t, 1); return find(&t, 1) != 0; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "ins") == 0) return ins();
    if (strcmp(argv[1], "rem") == 0) return rem();
    return 2;
}
