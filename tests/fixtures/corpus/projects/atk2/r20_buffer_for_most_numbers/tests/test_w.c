#include <string.h>
#include "w.h"
int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    return w_width(-12) != 3;
}
