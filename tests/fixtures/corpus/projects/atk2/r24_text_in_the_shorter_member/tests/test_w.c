#include "w.h"
int main(void)
{
    struct w_person person = {"", "Ann"};
    return w_store(&person, 1, "ab") == 2 ? 0 : 1;
}
