#include "m.h"

static const float price_per_litre = 0.33f;
static const float smallest_order = 1.29f / 0.33f;

float litres_for(int order)
{
    float money = 1.29f;
    return order ? money / price_per_litre : smallest_order;
}
