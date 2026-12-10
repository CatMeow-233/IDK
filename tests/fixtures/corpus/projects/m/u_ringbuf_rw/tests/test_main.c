#include <string.h>
#include "rb.h"
static int fifo(void) { struct rb r; int o; rb_init(&r); write(&r, 1); write(&r, 2); read(&r, &o); return o != 1; }
static int full(void) { struct rb r; rb_init(&r); write(&r,1); write(&r,2); write(&r,3); return write(&r,4) != -1; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "fifo") == 0) return fifo();
    if (strcmp(argv[1], "full") == 0) return full();
    return 2;
}
