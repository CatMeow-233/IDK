#include "w.h"
int main(void)
{
    struct w_item item = {"", "12"};
    return w_price(&item, "250 pieces") == 250 ? 0 : 1;
}
