#include "w.h"
#include <string.h>
int main(void)
{
    struct w_shelf shelf = {{{"", "", 1}, {"m", "", 2}, {"n", "", 3}}, "", 3};
    return w_sort(&shelf, "z") != 3 || strcmp(shelf.owner, "library") != 0;
}
