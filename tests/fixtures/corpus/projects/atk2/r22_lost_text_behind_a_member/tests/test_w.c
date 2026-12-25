#include <string.h>
#include "w.h"
int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    struct w_fields fields = {"", "ok"};
    w_write(fields.left, "", "xyz");
    return strcmp(fields.right, "ok");
}
