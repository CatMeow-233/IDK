#include <string.h>
#include "q.h"
static int f(void) { struct queue q; int o; clear(&q); push(&q, 1); push(&q, 2); pop(&q, &o); return o != 1 || index(&q, 2) != 0; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "f") == 0) return f();
    return 2;
}
