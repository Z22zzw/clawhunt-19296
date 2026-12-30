class Shelf < ActiveRecord::Base
 belongs_to :bin
 has_many :transfers
 def demand
  [daily*days+reserve-stock-inbound,0].max
 end
 def cases
  (demand+bin.pack-1)/bin.pack
 end
 def suggest
  [cases,bin.available/bin.pack].min*bin.pack
 end
 def snapshot
  attributes.slice('shop','stock','inbound','daily','days','reserve','lock_version').merge(
    'sku'=>bin.sku,'available'=>bin.available,'pack'=>bin.pack,'suggest'=>suggest,'demand'=>demand)
 end
 ##FEATURE
 def dispatch!(qty,ver,ticket)
   raise ArgumentError unless ticket.is_a?(String) && ticket.match?(/\A[A-Z0-9-]{4,30}\z/)
   self.class.transaction do
     reload
     next false if Transfer.exists?(ticket:ticket) || ver!=lock_version
     warehouse = bin.reload
     raise ArgumentError unless qty>0 && qty%warehouse.pack==0 && qty<=suggest
     warehouse.update!(available:warehouse.available-qty)
     update!(inbound:inbound+qty)
     transfers.create!(units:qty,ticket:ticket)
     true
   end
 end
end
