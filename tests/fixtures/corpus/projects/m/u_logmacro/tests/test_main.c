#include <string.h>
#include "stack.h"
static int ok(void) { struct stack s = {{0},0}; return stack_push(&s, 1) != 0; }
static int full(void) { struct stack s = {{0},2}; return stack_push(&s, 1) != -1; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "ok") == 0) return ok();
    if (strcmp(argv[1], "full") == 0) return full();
    return 2;
}
