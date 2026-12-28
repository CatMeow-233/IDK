#include "defect.h"
struct limits { unsigned low, high; };
static const struct limits *kept;
static void use_limits(struct limits limits)
{
    kept = &limits;
}
int main(void)
{
    struct limits limits = {ANY(5), 9};
    use_limits(limits);
    CHECK(kept->high == 9);
    return 0;
}
