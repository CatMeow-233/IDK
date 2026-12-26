#include "w.h"
int main(void)
{
    struct w_sheet sheet = {1, {"", ""}, "", 2};
    return w_cell(&sheet, 1, "25") == 36 ? 0 : 1;
}
