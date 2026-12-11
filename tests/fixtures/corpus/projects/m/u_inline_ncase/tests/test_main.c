#include <string.h>
#include "kv.h"
static int hit(void) { struct kv t[1] = {{"x", 4}}; int o = 0; return kv_lookup(t, 1, "x", &o) != 0 || o != 4; }
static int miss(void) { struct kv t[1] = {{"x", 4}}; int o = 0; return kv_lookup(t, 1, "y", &o) != -1; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "hit") == 0) return hit();
    if (strcmp(argv[1], "miss") == 0) return miss();
    return 2;
}
