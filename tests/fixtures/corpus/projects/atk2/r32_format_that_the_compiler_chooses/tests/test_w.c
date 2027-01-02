#include "w.h"
int main(void)
{
    struct w_item item = {1, "", "7"};
    return w_show(&item, 0, 0) == 0 ? 0 : 1;
}
