# Студент: Астафьев Игорь Сергеевич
"""Консольный симулятор фермера. Запуск: python farmer.py"""
from dataclasses import dataclass

CROPS={'wheat':{'name':'пшеница','seed_price':5,'days':2,'yield':4,'sale':6},'corn':{'name':'кукуруза','seed_price':10,'days':3,'yield':5,'sale':9},'potato':{'name':'картофель','seed_price':12,'days':3,'yield':6,'sale':10}}
ANIMALS={'chicken':{'name':'курица','price':25,'maturity':2,'product':'egg','sale':8},'cow':{'name':'корова','price':100,'maturity':4,'product':'milk','sale':20},'sheep':{'name':'овца','price':70,'maturity':3,'product':'wool','sale':15}}
@dataclass
class Plant:
    kind:str
    growth:int=0
    watered:bool=False
    @property
    def ready(self):return self.growth>=CROPS[self.kind]['days']
    def new_day(self):
        if self.watered:self.growth+=1
        self.watered=False
@dataclass
class Animal:
    kind:str
    age:int=0
    fed:bool=False
    products:int=0
    def new_day(self):
        self.age+=1
        if self.fed and self.age>=ANIMALS[self.kind]['maturity']:self.products+=1
        self.fed=False
class Farm:
    def __init__(self):
        self.balance=100;self.day=1;self.actions=0;self.field_capacity=5;self.animal_capacity=3
        self.seeds={'wheat':2,'corn':0,'potato':0};self.plants=[];self.animals=[Animal('chicken')]
        self.inventory={k:0 for k in [*CROPS,'egg','milk','wool']};self.upgrades=0
    @property
    def night(self):return self.actions>=3
    @property
    def won(self):return self.balance>=100000 and self.upgrades>0
    def _day(self):
        if self.night:raise ValueError('Наступила ночь: выберите сон')
    def _pay(self,amount):
        if amount>self.balance:raise ValueError('Недостаточно монет')
        self.balance-=amount
    @staticmethod
    def _quantity(q):
        if type(q) is not int or q<=0:raise ValueError('Количество должно быть положительным целым')
    def buy_seeds(self,kind,q):
        self._day();self._quantity(q)
        if kind not in CROPS:raise ValueError('Неизвестная культура')
        self._pay(CROPS[kind]['seed_price']*q);self.seeds[kind]+=q;self.actions+=1
    def buy_animal(self,kind):
        self._day()
        if kind not in ANIMALS:raise ValueError('Неизвестное животное')
        if len(self.animals)>=self.animal_capacity:raise ValueError('Не хватает мест')
        self._pay(ANIMALS[kind]['price']);self.animals.append(Animal(kind));self.actions+=1
    def plant(self,kind,q=1):
        self._day();self._quantity(q)
        if kind not in CROPS or self.seeds[kind]<q:raise ValueError('Не хватает семян')
        if len(self.plants)+q>self.field_capacity:raise ValueError('Не хватает полей')
        self.seeds[kind]-=q;self.plants.extend(Plant(kind) for _ in range(q));self.actions+=1
    def water(self):
        self._day();targets=[p for p in self.plants if not p.ready and not p.watered]
        if not targets:raise ValueError('Нет растений для полива')
        for p in targets:p.watered=True
        self.actions+=1
    def feed(self):
        self._day();targets=[a for a in self.animals if not a.fed]
        if not targets:raise ValueError('Все животные уже накормлены')
        self._pay(2*len(targets))
        for a in targets:a.fed=True
        self.actions+=1
    def harvest(self):
        self._day();ready=[p for p in self.plants if p.ready]
        if not ready:raise ValueError('Нет созревших растений')
        for p in ready:self.inventory[p.kind]+=CROPS[p.kind]['yield']
        self.plants=[p for p in self.plants if not p.ready];self.actions+=1
    def collect(self):
        self._day()
        if not any(a.products for a in self.animals):raise ValueError('Продуктов пока нет')
        for a in self.animals:self.inventory[ANIMALS[a.kind]['product']]+=a.products;a.products=0
        self.actions+=1
    def sell(self,kind,q):
        self._day();self._quantity(q)
        if kind not in self.inventory or self.inventory[kind]<q:raise ValueError('Не хватает товара')
        price=CROPS[kind]['sale'] if kind in CROPS else next(v['sale'] for v in ANIMALS.values() if v['product']==kind)
        self.inventory[kind]-=q;self.balance+=price*q;self.actions+=1
    def upgrade(self,kind):
        self._day()
        if kind not in ('fields','animals'):raise ValueError('Выберите fields или animals')
        self._pay(50*(self.upgrades+1))
        if kind=='fields':self.field_capacity+=5
        else:self.animal_capacity+=3
        self.upgrades+=1;self.actions+=1
    def sleep(self):
        # Ранний сон также разрешён: он завершает день без дополнительных покупок.
        for p in self.plants:p.new_day()
        for a in self.animals:a.new_day()
        self.day+=1;self.actions=0
    def status(self):
        return {'день':self.day,'ночь':self.night,'действий осталось':max(0,3-self.actions),'монеты':self.balance,'поля':f'{len(self.plants)}/{self.field_capacity}','животные':f'{len(self.animals)}/{self.animal_capacity}','семена':self.seeds.copy(),'товары':self.inventory.copy(),'готовых растений':sum(p.ready for p in self.plants),'цель достигнута':self.won}
def main():
    farm=Farm()
    print('Симулятор фермера. Цель: улучшить ферму и накопить 100000 монет.')
    print('Культуры: wheat, corn, potato. Животные: chicken, cow, sheep.')
    print('Цены семян/срок/урожай:',CROPS);print('Животные:',ANIMALS)
    while True:
        print('\n',farm.status())
        if farm.won:print('Поздравляем! Цель достигнута.');break
        print('1 семена, 2 животное, 3 посадить, 4 полить, 5 кормить, 6 урожай, 7 продукты, 8 продать, 9 улучшить, 10 сон, 0 выход')
        try:
            choice=input('Действие: ').strip()
            if choice=='0':break
            if choice=='1':farm.buy_seeds(input('Культура: ').strip(),int(input('Количество: ')))
            elif choice=='2':farm.buy_animal(input('Животное: ').strip())
            elif choice=='3':farm.plant(input('Культура: ').strip(),int(input('Количество: ')))
            elif choice=='4':farm.water()
            elif choice=='5':farm.feed()
            elif choice=='6':farm.harvest()
            elif choice=='7':farm.collect()
            elif choice=='8':farm.sell(input('Товар (wheat/corn/potato/egg/milk/wool): ').strip(),int(input('Количество: ')))
            elif choice=='9':farm.upgrade(input('fields или animals: ').strip())
            elif choice=='10':farm.sleep()
            else:print('Неизвестная команда')
        except (ValueError,KeyError) as e:print('Ошибка:',e)
        except (EOFError,KeyboardInterrupt):print('\nИгра завершена');break
if __name__=='__main__':main()
