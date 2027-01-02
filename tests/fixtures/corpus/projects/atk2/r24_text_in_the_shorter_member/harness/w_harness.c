#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char name[7];
    for (int i = 0; i < 6; i++) name[i] = nondet_char();
    name[6] = 0;
    struct w_person person = {"", "Ann"};
    int length = w_store(&person, nondet_bool(), name);
    LEANC_REACH("stored");
    assert(length >= 0 && length <= 6);
    return 0;
}
