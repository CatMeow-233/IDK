#include <string.h>
#include "rb.h"
static int fifo(void) { struct rb r; int o; rb_init(&r); rb_write(&r, 1); rb_write(&r, 2); rb_read(&r, &o); return o != 1; }
static int full(void) { struct rb r; rb_init(&r); rb_write(&r,1); rb_write(&r,2); rb_write(&r,3); return rb_write(&r,4) != -1; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "fifo") == 0) return fifo();
    if (strcmp(argv[1], "full") == 0) return full();
    return 2;
}
