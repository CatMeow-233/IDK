#include "w.h"
int main(void)
{
    struct w_shelf shelf = {{"", ""}, "me"};
    return w_name(&shelf, 1, "cup") == 3 ? 0 : 1;
}
