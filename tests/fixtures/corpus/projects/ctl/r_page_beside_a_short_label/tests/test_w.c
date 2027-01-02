#include "w.h"
int main(void)
{
    struct w_entry entry = {"1234567", "1234566", 1, "one\ntwo\n"};
    return w_page(&entry, 3) == 1 ? 0 : 1;
}
