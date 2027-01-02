#include "w.h"
int main(void)
{
    struct w_item item = {"", "12"};
    return w_show(&item, "250 pieces", 1) == 4 ? 0 : 1;
}
