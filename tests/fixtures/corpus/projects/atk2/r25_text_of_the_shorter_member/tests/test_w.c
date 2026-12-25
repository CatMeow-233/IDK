#include "w.h"
int main(void)
{
    struct w_record record = {"r12", "record"};
    return w_label(&record) == 3 ? 0 : 1;
}
