#include "w.h"
int main(void)
{
    struct w_entry entry = {"abc", "x"};
    return w_length(&entry) != 3;
}
