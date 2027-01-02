#include "w.h"
int main(void)
{
    struct w_sheet sheet = {{{"a"}, {"b"}}, "me"};
    return w_cells(&sheet, 1) == 1 ? 0 : 1;
}
