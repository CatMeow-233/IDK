#include "defect.h"

static const float price_per_litre = 0.33f;

static float litres_for(float money)
{
    return money / price_per_litre;
}

int main(void)
{
    float litres = litres_for(1.29f);
    CHECK(litres == 0x1.f45d14p+1f);
    return 0;
}
