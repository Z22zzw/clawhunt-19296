class Transfer < ActiveRecord::Base
 belongs_to :shelf
 def snapshot
  {ticket:ticket,units:units,stage:stage,sku:shelf.bin.sku,shop:shelf.shop}
 end
 ##FEATURE
 def receive!
  self.class.transaction do
   reload
   next false unless stage=='moving'
   row=shelf.reload
   row.update!(inbound:row.inbound-units,stock:row.stock+units)
   update!(stage:'received')
   true
  end
 end
end
